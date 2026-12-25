// SPDX-License-Identifier: MIT
pragma solidity ^0.8.19;

/**
 * @title DonationStorage
 * @dev Stores crowdfunding donation records permanently on Ethereum blockchain.
 *      Deployed on Sepolia Testnet.
 *      College Project - Intelligent Crowdfunding System with Anomaly Detection
 */
contract DonationStorage {

    // ─────────────────────────────────────────────
    // DATA STRUCTURES
    // ─────────────────────────────────────────────

    // Struct to hold one donation record
    struct Donation {
        uint256 transactionId;   // MySQL donation ID (links blockchain ↔ database)
        address donor;           // Donor's Ethereum wallet address
        string  campaign;        // Campaign title (string for readability)
        uint256 amount;          // Donation amount in smallest currency unit (paise for INR; e.g. Rs 10.50 = 1050)
        int256  fraudScore;      // ML anomaly score × 10000 (avoids decimals)
        bool    isSuspicious;    // True if ML flagged this donation
        uint256 timestamp;       // Block timestamp when stored
    }

    // ─────────────────────────────────────────────
    // STATE VARIABLES
    // ─────────────────────────────────────────────

    address public owner;                    // Contract deployer's address
    Donation[] public donations;             // Array of all stored donations
    uint256 public totalDonations;           // Counter for total donations stored

    // Maps MySQL donation ID → array index (for quick lookup)
    mapping(uint256 => uint256) public donationIndex;

    // ─────────────────────────────────────────────
    // EVENTS (logged to blockchain for monitoring)
    // ─────────────────────────────────────────────

    event DonationStored(
        uint256 indexed transactionId,
        address indexed donor,
        string campaign,
        uint256 amount,
        bool isSuspicious,
        uint256 timestamp
    );

    event SuspiciousDonationAlert(
        uint256 indexed transactionId,
        address indexed donor,
        int256 fraudScore
    );

    // ─────────────────────────────────────────────
    // CONSTRUCTOR
    // ─────────────────────────────────────────────

    constructor() {
        owner = msg.sender;   // Person who deploys the contract becomes owner
        totalDonations = 0;
    }

    // ─────────────────────────────────────────────
    // MAIN FUNCTIONS
    // ─────────────────────────────────────────────

    /**
     * @dev Store a new donation record on blockchain.
     * Called by Flask backend after every successful donation.
     *
     * @param _transactionId  MySQL donation row ID
     * @param _donor          Donor wallet address (use zero address if no wallet)
     * @param _campaign       Campaign title string
     * @param _amount         Amount in smallest currency unit (paise for INR; multiply rupees × 100)
     * @param _fraudScore     ML score × 10000 (e.g. -0.3456 → -3456)
     * @param _isSuspicious   True if ML model flagged this donation
     */
    function storeDonation(
        uint256 _transactionId,
        address _donor,
        string memory _campaign,
        uint256 _amount,
        int256  _fraudScore,
        bool    _isSuspicious
    ) public {

        // Build the donation struct
        Donation memory newDonation = Donation({
            transactionId: _transactionId,
            donor:         _donor,
            campaign:      _campaign,
            amount:        _amount,
            fraudScore:    _fraudScore,
            isSuspicious:  _isSuspicious,
            timestamp:     block.timestamp
        });

        // Store index mapping BEFORE pushing (so index 0 maps correctly)
        donationIndex[_transactionId] = donations.length;

        // Add to array
        donations.push(newDonation);
        totalDonations++;

        // Emit event (visible on Etherscan)
        emit DonationStored(
            _transactionId,
            _donor,
            _campaign,
            _amount,
            _isSuspicious,
            block.timestamp
        );

        // Emit extra alert for suspicious ones
        if (_isSuspicious) {
            emit SuspiciousDonationAlert(_transactionId, _donor, _fraudScore);
        }
    }

    // ─────────────────────────────────────────────
    // VIEW FUNCTIONS (free to call - no gas needed)
    // ─────────────────────────────────────────────

    /**
     * @dev Get all donations stored on blockchain.
     * Returns array of all Donation structs.
     */
    function getAllDonations() public view returns (Donation[] memory) {
        return donations;
    }

    /**
     * @dev Get a single donation by MySQL transaction ID.
     */
    function getDonationById(uint256 _transactionId)
        public view returns (Donation memory)
    {
        uint256 idx = donationIndex[_transactionId];
        return donations[idx];
    }

    /**
     * @dev Get total number of donations stored.
     */
    function getTotalDonations() public view returns (uint256) {
        return totalDonations;
    }

    /**
     * @dev Get count of suspicious donations.
     */
    function getSuspiciousCount() public view returns (uint256) {
        uint256 count = 0;
        for (uint256 i = 0; i < donations.length; i++) {
            if (donations[i].isSuspicious) {
                count++;
            }
        }
        return count;
    }
}
